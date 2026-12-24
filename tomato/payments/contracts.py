from __future__ import annotations

from typing import Protocol

from tomato.shared.unit_of_work import UnitOfWork


class PaymentReviewWriter(Protocol):
    async def ensure_review(self, work: UnitOfWork, receipt: int, reason: str) -> None: ...
