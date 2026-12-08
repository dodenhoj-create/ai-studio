# Layer 1 agent routers (tpl-layer1-interface inclusion, konzept v009
# 12.3.1 #2). Mounted next to the "AVS Neo Service (Identity + Request + Realisation + JML)" domain endpoints:
# - GET  /_agent/self  : self-descriptor (read-only, fully autonomous)
# - POST /_agent/intent: non-destructive business intents, autonomous
#   within policy boundaries (konzept 12.4 layer 1)
from fastapi import APIRouter

from src.interface.wiring import get_service

agent_router = APIRouter(prefix="/_agent")

# Semantic capability map derived from the Ebene 2 prozess artifact:
# every domain use case an agent may invoke as a business intent.
AGENT_CAPABILITIES = [{"fn": "gesch_ftsworkflow_joiner_mover_leaver_jml", "method": "POST", "name": "gesch_ftsworkflow_joiner_mover_leaver_jml", "path": "/gesch_ftsworkflow_joiner_mover_leaver_jml"}]

# Entity-typed use cases: /_agent/intent receives dict payloads and
# converts them into the domain entity model before the use-case call.
ENTITY_INPUTS = {}


@agent_router.get("/self")
async def agent_self_descriptor():
    # konzept 12.4 layer 1: fully autonomous read-only introspection of
    # capabilities, entities and API semantics of this interface layer.
    return {
        "module": "avs_neo_service_identity_request_realisation_jml",
        "title": "AVS Neo Service (Identity + Request + Realisation + JML)",
        "entities": ["Identity", "Request", "Realisation"],
        "capabilities": AGENT_CAPABILITIES,
        "agent_api": {"self": True, "intent": True},
    }


@agent_router.post("/intent")
async def agent_intent(intent: dict):
    # Dispatches a non-destructive business intent to the domain use
    # case. Infrastructure arrives only via the DI container (wiring).
    body = intent or {}
    action = str(body.get("action") or body.get("intent") or "")
    if not any(c.get("name") == action for c in AGENT_CAPABILITIES):
        return {"ok": False, "error": "unknown_intent", "action": action}
    payload = body.get("payload") or {}
    entity_class = ENTITY_INPUTS.get(action)
    if entity_class and isinstance(payload, dict):
        payload = globals()[entity_class](**payload)
    service = get_service()
    fn = getattr(service, "ausfuehren", None) or getattr(service, action)
    result = fn(payload)
    import inspect
    if inspect.isawaitable(result):
        result = await result
    return {"ok": True, "result": result}
