from __future__ import annotations

from datetime import datetime
from typing import Protocol

from tomato.shared.types import Row
from tomato.shared.unit_of_work import UnitOfWork


class OrderUnitOfWork(UnitOfWork, Protocol):
    async def find_by_key(self, uid: int, key: str) -> Row | None: ...
    async def menu_snapshot(
        self, kitchen: int, ids: list[int]
    ) -> tuple[str | None, dict[int, Row]]: ...
    async def save(self, order: Row, items: list[Row]) -> Row: ...
    async def lock_order(self, order_id: int) -> Row | None: ...
    async def apply_transition(
        self, facts: Row, target: str, reason: str | None, cutoff: datetime | None
    ) -> Row | None: ...
    async def change(
        self,
        order_id: int,
        event: str,
        at: datetime,
        actor: int | None = None,
        facts: Row | None = None,
        *,
        initial: bool = False,
    ) -> int: ...
    async def replay(self, oid: int, uid: int, target: str, reason: str | None) -> Row | None: ...
