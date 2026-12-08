# A2A (agent-to-agent) adapter (tpl-layer1-interface, konzept v009
# 12.2.2 #2). Rendered by generators/agent_interface_generator.py -
# ASCII-only module.
#
# Cross-domain agents discover this service via the A2A agent card,
# send protocol-1.x messages that translate into internal intents and
# receive the audit-linked receipts wrapped as A2A tasks.
from __future__ import annotations

from src.agent.errors import StructuredAgentError

A2A_PROTOCOL_VERSION = "1.0"
MODULE_NAME = 'geschaeftsworkflow_joiner_mover_leaver_jml'
MODULE_TITLE = 'Gesch\xe4ftsworkflow: Joiner-Mover-Leaver (JML)'
SUPPORTED_INTENTS = [{'intent_name': 'geschaeftsworkflow_joiner_mover_leaver_jml', 'description': "Business intent 'geschaeftsworkflow_joiner_mover_leaver_jml' of the Gesch\xe4ftsworkflow: Joiner-Mover-Leaver (JML) prozess artifact.", 'required_permissions': ['agent:intent.execute'], 'destructive': False, 'requires_human_approval': False}]
AGENT_ENDPOINTS = {
    "self": "/_agent/self",
    "intent": "/_agent/intent",
    "card": "/_agent/a2a",
}


class A2AAdapter:
    # Adapter exposing this service to cross-domain A2A agents
    # (konzept 12.2.2): discovery (agent card), message translation
    # and receipt wrapping. Non-destructive intents are autonomous,
    # destructive ones stay behind human approval (konzept 12.4).
    def __init__(self, self_description=None):
        self.self_description = self_description
        self.protocol_version = A2A_PROTOCOL_VERSION

    def _intents(self):
        if isinstance(self.self_description, dict):
            caps = self.self_description.get("capabilities") or {}
            listed = caps.get("supported_intents") or []
            if listed:
                return listed
        return SUPPORTED_INTENTS

    def agent_card(self) -> dict:
        # A2A Agent Card: identity + advertised skills for discovery.
        return {
            "name": MODULE_NAME,
            "title": MODULE_TITLE,
            "protocol_version": A2A_PROTOCOL_VERSION,
            "endpoints": dict(AGENT_ENDPOINTS),
            "capabilities": {"a2a": True, "dry_run": True,
                             "streaming": False},
            "skills": [
                {
                    "id": str(intent.get("intent_name")),
                    "description": str(intent.get("description") or ""),
                    "destructive": bool(intent.get("destructive")),
                    "requires_human_approval": bool(
                        intent.get("requires_human_approval")),
                }
                for intent in self._intents()
            ],
        }

    def translate_message(self, message) -> dict:
        # Inbound A2A message -> internal {"intent", "payload", ...}.
        if not isinstance(message, dict):
            raise StructuredAgentError(
                error_code="ERR_AGENT_A2A_MESSAGE_INVALID",
                human_message="The A2A message must be a JSON object.",
                remediation_hint=(
                    "Send a valid A2A message with protocol_version "
                    "1.x and data.intent."),
                error_category="VALIDATION",
                severity="LOW",
            )
        version = str(message.get("protocol_version")
                      or A2A_PROTOCOL_VERSION)
        if version.split(".")[0] != "1":
            raise StructuredAgentError(
                error_code="ERR_AGENT_A2A_VERSION_UNSUPPORTED",
                human_message=("Unsupported A2A protocol version: "
                               + version),
                remediation_hint=(
                    "Send A2A protocol version 1.x (major version 1)."),
                error_category="VALIDATION",
                severity="LOW",
            )
        data = message.get("data")
        if not isinstance(data, dict):
            data = dict(message)
        intent_name = str(data.get("intent") or data.get("action")
                          or "").strip()
        if not intent_name:
            raise StructuredAgentError(
                error_code="ERR_AGENT_A2A_MESSAGE_INVALID",
                human_message="The A2A message carries no intent.",
                remediation_hint=(
                    "Set data.intent to one of the skills advertised "
                    "in the agent card."),
                error_category="VALIDATION",
                severity="LOW",
            )
        payload = data.get("payload")
        if not isinstance(payload, dict):
            payload = {}
        return {
            "intent": intent_name,
            "payload": payload,
            "protocol_version": version,
        }

    def wrap_receipt(self, receipt) -> dict:
        # ExecutionReceipt (audit-linked) -> A2A task artifact.
        safe_receipt = receipt if isinstance(receipt, dict) else {}
        rid = str(safe_receipt.get("receipt_id") or "")
        ok = bool(safe_receipt.get("ok"))
        return {
            "id": rid,
            "kind": "task",
            "status": {"state": "completed" if ok else "failed"},
            "artifacts": [
                {
                    "artifact_id": str(
                        safe_receipt.get("audit_ref")
                        or ("audit:" + rid)),
                    "mime_type": "application/json",
                    "parts": [safe_receipt],
                }
            ],
        }


def a2a_adapter(self_description=None) -> A2AAdapter:
    # Floor anchor (konzept 12.3.2): cross-domain (A2A) adapter.
    return A2AAdapter(self_description)
