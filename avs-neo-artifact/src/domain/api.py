"""Domain API facade for the IDM module.

Re-exports the use case so the interface layer can import from
src.domain.api (konzept v009 12.6 integration glue).
"""
from src.domain.services import GeschaeftsworkflowJoinerMoverLeaverJmlUseCase

__all__ = ["GeschaeftsworkflowJoinerMoverLeaverJmlUseCase"]
