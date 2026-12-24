from datetime import datetime
from typing import Protocol

from tomato.shared.unit_of_work import UnitOfWork


class OrderExpiry(Protocol):
    async def expire_if_due(self, work: UnitOfWork, facts: dict, now: datetime) -> dict: ...


class OrderChangeRecorder(Protocol):
    async def record_change(
        self, work: UnitOfWork, order_id: int, event: str, at: datetime, actor=None, facts=None
    ) -> None: ...
