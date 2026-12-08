# Interface Layer (konzept v009 12.1.1 section 2.1): FastAPI routers for
# the "Api" module. No business logic lives here - every
# endpoint translates the request into a domain use-case call. The
# Infrastructure layer is referenced ONLY by the DI container in
# wiring.py; this module imports the Domain layer and never the
# Infrastructure layer (strict dependency rule, konzept 12.1.1 #3).
from fastapi import APIRouter, Body, Depends

from src.domain.api import GeschaeftsworkflowJoinerMoverLeaverJmlUseCase
from src.interface.agent_router import agent_router
from src.interface.wiring import get_service

router = APIRouter(prefix="/api")


@router.post("/auth/login")
async def auth_login(payload: dict = Body(default=None),
                          service: GeschaeftsworkflowJoinerMoverLeaverJmlUseCase = Depends(get_service)):
    # Translation into the domain use case (no business logic here).
    payload = payload or {}
    return await service.ausfuehren(payload)


@router.get("/auth/verify")
async def auth_verify(payload: dict = Body(default=None),
                          service: GeschaeftsworkflowJoinerMoverLeaverJmlUseCase = Depends(get_service)):
    # Translation into the domain use case (no business logic here).
    payload = payload or {}
    return await service.ausfuehren(payload)


@router.get("/users")
async def users_list(payload: dict = Body(default=None),
                          service: GeschaeftsworkflowJoinerMoverLeaverJmlUseCase = Depends(get_service)):
    # Translation into the domain use case (no business logic here).
    payload = payload or {}
    return await service.ausfuehren(payload)


@router.post("/users")
async def users_create(payload: dict = Body(default=None),
                          service: GeschaeftsworkflowJoinerMoverLeaverJmlUseCase = Depends(get_service)):
    # Translation into the domain use case (no business logic here).
    payload = payload or {}
    return await service.ausfuehren(payload)


@router.get("/users/{item_id}")
async def users_get(payload: dict = Body(default=None),
                          service: GeschaeftsworkflowJoinerMoverLeaverJmlUseCase = Depends(get_service)):
    # Translation into the domain use case (no business logic here).
    payload = payload or {}
    return await service.ausfuehren(payload)


@router.put("/users/{item_id}")
async def users_update(payload: dict = Body(default=None),
                          service: GeschaeftsworkflowJoinerMoverLeaverJmlUseCase = Depends(get_service)):
    # Translation into the domain use case (no business logic here).
    payload = payload or {}
    return await service.ausfuehren(payload)


@router.delete("/users/{item_id}")
async def users_delete(payload: dict = Body(default=None),
                          service: GeschaeftsworkflowJoinerMoverLeaverJmlUseCase = Depends(get_service)):
    # Translation into the domain use case (no business logic here).
    payload = payload or {}
    return await service.ausfuehren(payload)


@router.get("/roles")
async def roles_list(payload: dict = Body(default=None),
                          service: GeschaeftsworkflowJoinerMoverLeaverJmlUseCase = Depends(get_service)):
    # Translation into the domain use case (no business logic here).
    payload = payload or {}
    return await service.ausfuehren(payload)


@router.post("/roles")
async def roles_create(payload: dict = Body(default=None),
                          service: GeschaeftsworkflowJoinerMoverLeaverJmlUseCase = Depends(get_service)):
    # Translation into the domain use case (no business logic here).
    payload = payload or {}
    return await service.ausfuehren(payload)


@router.get("/roles/{item_id}")
async def roles_get(payload: dict = Body(default=None),
                          service: GeschaeftsworkflowJoinerMoverLeaverJmlUseCase = Depends(get_service)):
    # Translation into the domain use case (no business logic here).
    payload = payload or {}
    return await service.ausfuehren(payload)


@router.put("/roles/{item_id}")
async def roles_update(payload: dict = Body(default=None),
                          service: GeschaeftsworkflowJoinerMoverLeaverJmlUseCase = Depends(get_service)):
    # Translation into the domain use case (no business logic here).
    payload = payload or {}
    return await service.ausfuehren(payload)


@router.delete("/roles/{item_id}")
async def roles_delete(payload: dict = Body(default=None),
                          service: GeschaeftsworkflowJoinerMoverLeaverJmlUseCase = Depends(get_service)):
    # Translation into the domain use case (no business logic here).
    payload = payload or {}
    return await service.ausfuehren(payload)


@router.get("/permissions")
async def permissions_list(payload: dict = Body(default=None),
                          service: GeschaeftsworkflowJoinerMoverLeaverJmlUseCase = Depends(get_service)):
    # Translation into the domain use case (no business logic here).
    payload = payload or {}
    return await service.ausfuehren(payload)


@router.post("/permissions")
async def permissions_create(payload: dict = Body(default=None),
                          service: GeschaeftsworkflowJoinerMoverLeaverJmlUseCase = Depends(get_service)):
    # Translation into the domain use case (no business logic here).
    payload = payload or {}
    return await service.ausfuehren(payload)


@router.post("/jml/join")
async def jml_join(payload: dict = Body(default=None),
                          service: GeschaeftsworkflowJoinerMoverLeaverJmlUseCase = Depends(get_service)):
    # Translation into the domain use case (no business logic here).
    payload = payload or {}
    return await service.ausfuehren(payload)


@router.post("/jml/move")
async def jml_move(payload: dict = Body(default=None),
                          service: GeschaeftsworkflowJoinerMoverLeaverJmlUseCase = Depends(get_service)):
    # Translation into the domain use case (no business logic here).
    payload = payload or {}
    return await service.ausfuehren(payload)


@router.post("/jml/leave")
async def jml_leave(payload: dict = Body(default=None),
                          service: GeschaeftsworkflowJoinerMoverLeaverJmlUseCase = Depends(get_service)):
    # Translation into the domain use case (no business logic here).
    payload = payload or {}
    return await service.ausfuehren(payload)


def mount_agent_routers(app) -> None:
    # tpl-layer1-interface inclusion (konzept 12.3.1 #7): the layer 1
    # agent routers /_agent/self and /_agent/intent run in the same
    # FastAPI instance as the domain endpoints. Called automatically by
    # create_app().
    app.include_router(agent_router)


def create_app():
    # Composition root: mounts /_agent/self, /_agent/intent and the
    # router covering all api use cases into one app.
    from fastapi import FastAPI

    app = FastAPI(title="Api")
    mount_agent_routers(app)
    app.include_router(router)
    return app
