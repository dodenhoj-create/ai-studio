"""infrastructure facade for module 'avs_neo_service_identity_request_realisation_jml' (generated).

Bridges the import names used by the interface/agent templates to
the module/class layout emitted by the domain/infrastructure
templates (konzept v009 13_agent_native_software.md s12.6 (Integration 3-Ebenen-Modell)). Auto-generated glue: edit the
templates or the pipeline, never this file by hand.
"""


from src.infrastructure.db_repos import IdentityRepository as _IdentityRepository_base


class IdentityRepository(_IdentityRepository_base):
    """DI completion for the domain port AbstractIdentityRepository (pipeline assembly glue, konzept 12.6): the abstract methods the
    adapter template leaves open bridge to the adapter methods.
    """

    async def get(self, entity_id: str):
        # bridge to adapter counterpart 'load' (sync)
        return self.load(entity_id)

    async def get_all(self):
        # bridge to adapter counterpart 'list' (sync)
        return self.list()



__all__ = ['IdentityRepository']
