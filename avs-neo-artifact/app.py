"""Api - agent-native software artifact (generated).

Assembled by the julyve AI Studio code generator pipeline from all 7
lifecycle templates (konzept v009 13_agent_native_software.md s12.6,
Integration 3-Ebenen-Modell):

- Domain Layer         src/domain/         entities, services, rules, ports
- Infrastructure Layer src/infrastructure/ db_repos, cache, external adapters
- Interface Layer      src/interface/      FastAPI routers + DI container (wiring)
- Compliance DNA       src/compliance/     pii_vault, audit_logger, consent, ... (Layer 0)
- Agent Interface      src/agent/          /_agent/self + /_agent/intent + dry run (Layer 1)
- Deploy               src/deploy/         ODDS emitter, approval gate, rollback (Layer 2)
- Operate              src/operate/        /_agent/state, backup, heal, update (Layer 3)

Artifact: urn:julyve:eam:artifact:api:v1.0.0
Run: python app.py   or   uvicorn app:app --host 0.0.0.0 --port 8080
"""
from fastapi import FastAPI

from src.agent.self_router import mount_agent_interface
from src.deploy.approval_gate import build_agent_router
from src.interface.wiring import get_service
from src.interface.api import create_app as _create_interface_app


def _mount_operate_routers(app: FastAPI) -> None:
    # Layer 3 endpoints share the /_agent prefix (konzept v009 12.2.4).
    from src.operate.backup_router import mount_fastapi as _mount_backup
    from src.operate.capacity import mount_fastapi as _mount_capacity
    from src.operate.cve_monitor import mount_fastapi as _mount_cve
    from src.operate.heal_router import mount_fastapi as _mount_heal
    from src.operate.state_router import mount_fastapi as _mount_state
    from src.operate.update_router import mount_fastapi as _mount_update

    for _mount in (_mount_state, _mount_backup, _mount_heal, _mount_update,
                   _mount_cve, _mount_capacity):
        _mount(app)


def create_agent_native_app() -> FastAPI:
    # Composition root (konzept v009 12.6): one FastAPI app, all four
    # layers, one agent surface. DI runs through the Interface wiring
    # container (Infrastructure -> Domain, konzept 12.1.1 section 3).
    app = _create_interface_app()
    app.state.get_service = get_service
    mount_agent_interface(app)
    app.include_router(build_agent_router())
    _mount_operate_routers(app)
    return app


app = create_agent_native_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8080)
