# Agent-native semantic error handler (tpl-layer1-interface,
# konzept v009 12.2.2 #3). Rendered by
# generators/agent_interface_generator.py - ASCII-only module.
#
# No unstructured HTTP-500 output: every agent-facing failure maps to
# an AgentStructuredError carrying error_code, error_category,
# severity, human_message, agent_remediation_hint and retry_strategy.
from __future__ import annotations

import uuid

ERROR_CATEGORIES = ("VALIDATION", "COMPLIANCE_BLOCK", "DEPENDENCY",
                    "AUTHZ", "INTERNAL")
ERROR_SEVERITIES = ("LOW", "MEDIUM", "HIGH", "CRITICAL")

# Retry semantics per error category (konzept AgentStructuredError).
_RETRYABLE = {
    "VALIDATION": False,
    "COMPLIANCE_BLOCK": False,
    "DEPENDENCY": True,
    "AUTHZ": False,
    "INTERNAL": True,
}
_BACKOFF_SECONDS = {"DEPENDENCY": 5.0, "INTERNAL": 2.0}


class StructuredAgentError(Exception):
    # One semantic agent error; the agent routers raise it and the
    # mounted exception handlers translate it to the JSON contract.
    def __init__(self, error_code, human_message, remediation_hint,
                 error_category="VALIDATION", severity="MEDIUM"):
        super().__init__(error_code + ": " + human_message)
        if error_category not in ERROR_CATEGORIES:
            raise ValueError("unknown error_category: "
                             + str(error_category))
        if severity not in ERROR_SEVERITIES:
            raise ValueError("unknown severity: " + str(severity))
        self.error_code = str(error_code)
        self.error_category = str(error_category)
        self.severity = str(severity)
        self.human_message = str(human_message)
        self.remediation_hint = str(remediation_hint)

    def to_structured_error(self, trace_id=None) -> dict:
        # AgentStructuredError contract (konzept 12.2.2 #3).
        return {
            "error_code": self.error_code,
            "error_category": self.error_category,
            "severity": self.severity,
            "human_message": self.human_message,
            "agent_remediation_hint": self.remediation_hint,
            "retry_strategy": {
                "retryable": _RETRYABLE[self.error_category],
                "backoff_seconds":
                    _BACKOFF_SECONDS.get(self.error_category),
                "required_state_change_before_retry": None,
            },
            "trace_id": str(trace_id) if trace_id else uuid.uuid4().hex,
        }


def unknown_intent_error(action, supported_intents) -> StructuredAgentError:
    # VALIDATION error pointing the agent at the advertised capabilities.
    return StructuredAgentError(
        error_code="ERR_AGENT_INTENT_UNKNOWN",
        human_message="Unknown business intent: '" + str(action) + "'.",
        remediation_hint=(
            "Call GET /_agent/self and use only intent_name values from "
            "capabilities.supported_intents: "
            + ", ".join(str(name) for name in map(str, supported_intents))),
        error_category="VALIDATION",
        severity="LOW",
    )


def approval_required_error(action) -> StructuredAgentError:
    # AUTHZ error: destructive intents stay behind human approval
    # (konzept 12.4 autonomy matrix, layer 1).
    return StructuredAgentError(
        error_code="ERR_AGENT_INTENT_APPROVAL_REQUIRED",
        human_message=("Intent '" + str(action) + "' mutates state and "
                       "requires a human approval token."),
        remediation_hint=(
            "Acquire human approval (konzept 12.4) before retrying; "
            "the intent is flagged destructive."),
        error_category="AUTHZ",
        severity="CRITICAL",
    )


def compliance_state_error(missing) -> StructuredAgentError:
    # COMPLIANCE_BLOCK error: the compliance floor forbids describing a
    # service without its Layer 0 compliance status.
    return StructuredAgentError(
        error_code="ERR_AGENT_COMPLIANCE_STATE_MISSING",
        human_message=(
            "Self-Description violates the compliance floor, missing: "
            + ", ".join(str(field) for field in missing)),
        remediation_hint=(
            "Regenerate the service with Layer 0 compliance DNA "
            "attached (tpl-layer0-compliance) so compliance_status is "
            "populated."),
        error_category="COMPLIANCE_BLOCK",
        severity="CRITICAL",
    )


def payload_invalid_error(action, detail) -> StructuredAgentError:
    # VALIDATION error for payloads failing entity validation.
    return StructuredAgentError(
        error_code="ERR_AGENT_PAYLOAD_INVALID",
        human_message=("Payload for intent '" + str(action) + "' failed "
                       "validation: " + str(detail)),
        remediation_hint=(
            "Align the payload with the fields advertised in "
            "capabilities.supported_intents and retry."),
        error_category="VALIDATION",
        severity="MEDIUM",
    )


def semantic_error_handler(error, trace_id=None) -> dict:
    # Floor anchor + semantic error mapping (konzept 12.2.2 #3):
    # arbitrary failures become deterministic agent-readable errors.
    if isinstance(error, StructuredAgentError):
        return error.to_structured_error(trace_id)
    fallback = StructuredAgentError(
        error_code="ERR_AGENT_INTERNAL_ERROR",
        human_message=str(error) or "Internal failure.",
        remediation_hint=("Unrelated to the request payload; retry "
                          "after the backoff window."),
        error_category="INTERNAL",
        severity="HIGH",
    )
    return fallback.to_structured_error(trace_id)
