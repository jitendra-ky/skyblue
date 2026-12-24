from __future__ import annotations

from typing import Protocol

from tomato.shared.unit_of_work import UnitOfWork


class OfferCloser(Protocol):
    async def close_offer(self, work: UnitOfWork, offer: int, reason: str) -> None: ...


class AssignmentReleaser(Protocol):
    async def release(self, work: UnitOfWork, assignment: int, reason: str) -> None: ...
