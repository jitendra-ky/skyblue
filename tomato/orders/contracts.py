from __future__ import annotations

from datetime import datetime
from typing import Protocol

from tomato.shared.types import Row
from tomato.shared.unit_of_work import UnitOfWork


class OrderExpiry(Protocol):
    async def expire_if_due(self, work: UnitOfWork, facts: Row, now: datetime) -> Row: ...


class OrderChangeRecorder(Protocol):
    async def record_change(
        self,
        work: UnitOfWork,
        order_id: int,
        event: str,
        at: datetime,
        actor: int | None = None,
        facts: Row | None = None,
    ) -> None: ...
