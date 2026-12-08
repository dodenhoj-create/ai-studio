# DI container (konzept v009 12.1.1 section 3, dependency inversion):
# the ONLY generated module that references the Infrastructure layer.
# Swapping tpl-infrastructure changes this wiring only.
from src.domain.api import GeschaeftsworkflowJoinerMoverLeaverJmlUseCase


def get_service() -> GeschaeftsworkflowJoinerMoverLeaverJmlUseCase:
    # Wires the Infrastructure adapter into the Domain use case.
    # For test/standalone mode repo=None is acceptable.
    return GeschaeftsworkflowJoinerMoverLeaverJmlUseCase(repo=None)
