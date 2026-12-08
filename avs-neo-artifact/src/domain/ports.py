"""Repository-Ports (ABC-Interfaces) des Domain Layers.

Konzept v009 12.1.1: Ports + Adapters - der Domain Layer definiert
abstrakte Repositories, der Infrastructure Layer (tpl-infrastructure)
implementiert sie via Dependency Injection. Rein deklarativ: KEIN I/O,
keine Treiber-Importe (nur das abc-Modul).
"""
from __future__ import annotations

import abc
from src.domain.entities import Identity, Request, Realisation

class AbstractIdentityRepository(abc.ABC):
    """Repository-Port fuer Entitaet "identity" (konzept 12.1.1)."""

    @abc.abstractmethod
    async def save(self, entity: Identity) -> None:
        """Speichert die Entitaet - implementiert vom Infrastructure Layer."""

    @abc.abstractmethod
    async def get(self, entity_id: str) -> Identity | None:
        """Liest eine Entitaet per ID - rein deklarativ, kein Treiber."""

    @abc.abstractmethod
    async def get_all(self) -> list[Identity]:
        """Liest alle Entitaeten - rein deklarativ, kein Treiber."""

    @abc.abstractmethod
    async def delete(self, entity_id: str) -> None:
        """Loescht die Entitaet mit dieser ID - rein deklarativ, kein Treiber."""

class AbstractRequestRepository(abc.ABC):
    """Repository-Port fuer Entitaet "request" (konzept 12.1.1)."""

    @abc.abstractmethod
    async def save(self, entity: Request) -> None:
        """Speichert die Entitaet - implementiert vom Infrastructure Layer."""

    @abc.abstractmethod
    async def get(self, entity_id: str) -> Request | None:
        """Liest eine Entitaet per ID - rein deklarativ, kein Treiber."""

    @abc.abstractmethod
    async def get_all(self) -> list[Request]:
        """Liest alle Entitaeten - rein deklarativ, kein Treiber."""

    @abc.abstractmethod
    async def delete(self, entity_id: str) -> None:
        """Loescht die Entitaet mit dieser ID - rein deklarativ, kein Treiber."""

class AbstractRealisationRepository(abc.ABC):
    """Repository-Port fuer Entitaet "realisation" (konzept 12.1.1)."""

    @abc.abstractmethod
    async def save(self, entity: Realisation) -> None:
        """Speichert die Entitaet - implementiert vom Infrastructure Layer."""

    @abc.abstractmethod
    async def get(self, entity_id: str) -> Realisation | None:
        """Liest eine Entitaet per ID - rein deklarativ, kein Treiber."""

    @abc.abstractmethod
    async def get_all(self) -> list[Realisation]:
        """Liest alle Entitaeten - rein deklarativ, kein Treiber."""

    @abc.abstractmethod
    async def delete(self, entity_id: str) -> None:
        """Loescht die Entitaet mit dieser ID - rein deklarativ, kein Treiber."""
