from datetime import datetime
from typing import Protocol

from tomato.identity.contracts import Principal


class OrderSnapshotReader(Protocol):
    async def read_snapshot(
        self, principal: Principal, order_id: int, as_of: datetime | None = None
    ) -> dict: ...
